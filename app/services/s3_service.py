import boto3
import os
from typing import Optional, BinaryIO
from botocore.exceptions import ClientError
import tempfile

class S3Service:
    def __init__(self):
        self.aws_access_key_id = os.getenv("AWS_ACCESS_KEY_ID")
        self.aws_secret_access_key = os.getenv("AWS_SECRET_ACCESS_KEY")
        self.bucket_name = os.getenv("AWS_S3_BUCKET_NAME", "icp-scoring-case-studies")
        self.region_name = os.getenv("AWS_REGION", "us-east-1")
        
        if not self.aws_access_key_id or not self.aws_secret_access_key:
            raise ValueError("AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set in environment variables")
        
        self.s3_client = boto3.client(
            's3',
            aws_access_key_id=self.aws_access_key_id,
            aws_secret_access_key=self.aws_secret_access_key,
            region_name=self.region_name
        )
        
        # Create bucket if it doesn't exist
        self._ensure_bucket_exists()
    
    def upload_file(self, file_content: bytes, s3_key: str, content_type: Optional[str] = None) -> str:
        """
        Upload a file to S3
        
        Args:
            file_content: File content as bytes
            s3_key: S3 object key (path in bucket)
            content_type: Optional content type (e.g., 'application/pdf')
        
        Returns:
            S3 key of uploaded file
        """
        try:
            extra_args = {}
            if content_type:
                extra_args['ContentType'] = content_type
            
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=s3_key,
                Body=file_content,
                **extra_args
            )
            return s3_key
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')
            error_msg = e.response.get('Error', {}).get('Message', str(e))
            
            if error_code == 'AccessDenied':
                raise Exception(
                    f"S3 Access Denied: Your AWS IAM user doesn't have permission to upload files to bucket '{self.bucket_name}'. "
                    f"Please ensure your IAM user has the following permissions:\n"
                    f"- s3:PutObject\n"
                    f"- s3:GetObject\n"
                    f"- s3:DeleteObject\n"
                    f"on resource: arn:aws:s3:::{self.bucket_name}/*\n"
                    f"Original error: {error_msg}"
                )
            else:
                raise Exception(f"Failed to upload file to S3: {error_msg}")
    
    def download_file(self, s3_key: str) -> bytes:
        """
        Download a file from S3
        
        Args:
            s3_key: S3 object key
        
        Returns:
            File content as bytes
        """
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=s3_key
            )
            return response['Body'].read()
        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchKey':
                raise FileNotFoundError(f"File not found in S3: {s3_key}")
            raise Exception(f"Failed to download file from S3: {str(e)}")
    
    def download_to_temp_file(self, s3_key: str, file_extension: str = "") -> str:
        """
        Download a file from S3 to a temporary file
        
        Args:
            s3_key: S3 object key
            file_extension: File extension (e.g., '.pdf', '.docx')
        
        Returns:
            Path to temporary file
        """
        file_content = self.download_file(s3_key)
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=file_extension)
        temp_file.write(file_content)
        temp_file.close()
        return temp_file.name
    
    def delete_file(self, s3_key: str) -> bool:
        """
        Delete a file from S3
        
        Args:
            s3_key: S3 object key
        
        Returns:
            True if successful, False otherwise
        """
        try:
            self.s3_client.delete_object(
                Bucket=self.bucket_name,
                Key=s3_key
            )
            return True
        except ClientError as e:
            print(f"Failed to delete file from S3: {str(e)}")
            return False
    
    def generate_s3_key(self, user_id: int, filename: str) -> str:
        """
        Generate S3 key for a case study file
        
        Args:
            user_id: User ID
            filename: Original filename
        
        Returns:
            S3 key (path)
        """
        # Use user_id and filename to create unique path
        # Format: case_studies/user_id/filename
        return f"case_studies/{user_id}/{filename}"
    
    def file_exists(self, s3_key: str) -> bool:
        """
        Check if a file exists in S3
        
        Args:
            s3_key: S3 object key
        
        Returns:
            True if file exists, False otherwise
        """
        try:
            self.s3_client.head_object(
                Bucket=self.bucket_name,
                Key=s3_key
            )
            return True
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                return False
            raise Exception(f"Failed to check file existence in S3: {str(e)}")
    
    def _ensure_bucket_exists(self):
        """
        Check if bucket exists, create it if it doesn't
        """
        try:
            # Try to get bucket location (this will fail if bucket doesn't exist)
            self.s3_client.head_bucket(Bucket=self.bucket_name)
            print(f"S3 bucket '{self.bucket_name}' already exists")
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')
            if error_code == '404' or error_code == '403':
                # Bucket doesn't exist, create it
                try:
                    if self.region_name == 'us-east-1':
                        # us-east-1 is the default region, LocationConstraint should not be specified
                        self.s3_client.create_bucket(Bucket=self.bucket_name)
                    else:
                        # For other regions, specify LocationConstraint
                        self.s3_client.create_bucket(
                            Bucket=self.bucket_name,
                            CreateBucketConfiguration={
                                'LocationConstraint': self.region_name
                            }
                        )
                    print(f"Successfully created S3 bucket '{self.bucket_name}' in region '{self.region_name}'")
                except ClientError as create_error:
                    error_code = create_error.response.get('Error', {}).get('Code', '')
                    error_msg = create_error.response.get('Error', {}).get('Message', str(create_error))
                    
                    # If bucket was created by another process between check and create, that's okay
                    if 'BucketAlreadyOwnedByYou' in str(create_error) or 'BucketAlreadyExists' in str(create_error) or error_code == 'BucketAlreadyOwnedByYou':
                        print(f"S3 bucket '{self.bucket_name}' was created by another process")
                    elif error_code == 'AccessDenied':
                        print(f"WARNING: Cannot create S3 bucket '{self.bucket_name}': Access Denied. "
                              f"Bucket may need to be created manually or IAM permissions need to be updated.")
                        print(f"Bucket '{self.bucket_name}' may already exist. Continuing...")
                    else:
                        raise Exception(f"Failed to create S3 bucket '{self.bucket_name}': {error_msg}")
            elif error_code == 'AccessDenied':
                # Bucket might exist but we don't have permission to check
                print(f"WARNING: Cannot verify S3 bucket '{self.bucket_name}': Access Denied. "
                      f"Assuming bucket exists and continuing...")
            else:
                # Some other error (permissions, etc.)
                error_msg = e.response.get('Error', {}).get('Message', str(e))
                print(f"WARNING: Could not verify S3 bucket '{self.bucket_name}': {error_msg}. Continuing...")
